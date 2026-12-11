private import ScalarValues::*;

package RelatedIncorrectActionWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action collectRequest;
        action verifyRequest;
        action rejectRequest;
        action verifyPayment;
        action scheduleShipment;
        action notifyCustomer;

        first start then collectRequest;
        first collectRequest then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then verifyPayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first verifyPayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
