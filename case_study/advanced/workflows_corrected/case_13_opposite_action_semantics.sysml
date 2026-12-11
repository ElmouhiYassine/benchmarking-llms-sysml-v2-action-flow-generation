private import ScalarValues::*;

package OppositeActionSemanticsWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action collectRequest;
        action verifyRequest;
        action rejectRequest;
        action cancelPayment;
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
        first parallelFork then cancelPayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first cancelPayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
