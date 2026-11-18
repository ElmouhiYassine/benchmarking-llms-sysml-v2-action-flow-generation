private import ScalarValues::*;

package ExtraIntermediateActionWorkflow {
    action def ProcessRequest {

        attribute isValid : Boolean;

        action collectRequest;
        action verifyRequest;
        action rejectRequest;
        action handlePayment;
        action scheduleShipment;
        action notifyCustomer;
        action saveDocuments;

        first start then collectRequest;
        first collectRequest then saveDocuments;
        first saveDocuments then verifyRequest;

        decide validityDecision;
        first verifyRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;
        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then handlePayment;
        first parallelFork then scheduleShipment;

        join parallelJoin;
        first handlePayment then parallelJoin;
        first scheduleShipment then parallelJoin;
        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
    }
}
